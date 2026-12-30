# flags: --skip-magic-trailing-comma
async def main():
    first_result, second_result = await (client.fetch_the_first_and_second_results_from_the_server)
    first_result, second_result = (await (client.fetch_first_and_second_results_from_the_server(arg)))
    first_result, second_result = await (client.fetch_results(argument_number_one, argument_number_two))
    results[some_index_value] = await (client.fetch_the_first_and_second_results_from_the_server_now)
    first_result, second_result = await client.fetch_the_first_and_second_results_from_the_server


# output


async def main():
    first_result, second_result = await (
        client.fetch_the_first_and_second_results_from_the_server
    )
    first_result, second_result = await (
        client.fetch_first_and_second_results_from_the_server(arg)
    )
    first_result, second_result = await client.fetch_results(
        argument_number_one, argument_number_two
    )
    results[some_index_value] = (
        await client.fetch_the_first_and_second_results_from_the_server_now
    )
    first_result, second_result = (
        await client.fetch_the_first_and_second_results_from_the_server
    )
